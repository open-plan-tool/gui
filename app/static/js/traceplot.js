const scen_ts_length = parseInt(scen_ts_length_str);

const config = {
    showLink: false,
    responsive: true,
    scrollZoom: true,
    modeBarButtonsToRemove: [
        'select2d',
        'lasso2d',
        'toImage',
        'lassoSelect',
        'boxSelect',
        'hoverClosestCartesian',
        'hoverCompareCartesian',
        'toggleSpikelines']
}; //displayModeBar: true
const layout = {
    height: 220,
    margin:{
        b:45,
        l:60,
        r:60,
        t:15,
    },
    xaxis:{
        type: "date",
        title: { text: gettext("Time Range") },
    },
    yaxis:{
        title: { text: "" }
    }
};


function makePlotly( x, y, plot_id="",userLayout=null){

    // get the handle of the plotly plot
    if(plot_id == ""){
        plot_id = PLOT_ID;
    }
    var plotDiv = document.getElementById(plot_id);

    // if the timestamps from the scenario are available, loads them
    var ts_timestamps_div = document.getElementById("input_timeseries_timestamps");
    if (ts_timestamps_div){
        var ts_timestamps = JSON.parse(ts_timestamps_div.querySelector("textarea").value);
        // only replace the x values with timestamps if they match the y values, otherwise the error
        // will be confusing to the enduser
        if(ts_timestamps.length == y.length){
            x = ts_timestamps
        }
    }

    var plotLayout = {...layout};
    // guess whether x is a number or a date and adjust the axis type accordingly
    if(isNaN(x[0]) == false){
        plotLayout.xaxis.type = "linear";
    }
    else{
        plotLayout.xaxis.type = "date";
    }
    plotLayout.xaxis.autorange = "true";

    // todo get the field thanks to plot_id and make and endpoint to get the ylabel
    plotLayout.yaxis.title.text= "" ;

    plotLayout = {...plotLayout, ...userLayout};
    var traces = [{type: "scatter", x: x, y: y}];

    Plotly.newPlot(plotDiv, traces, plotLayout, config);
    // simulate a click on autoscale
    plotDiv.querySelector('[data-title="Autoscale"]').click()
};


function getTimeseriesValues(ts_id, param_name=""){
    //tsGetUrl and current_scen_id are defined in scenario_step2.html
    fetch(tsGetUrl + "/" + ts_id + "?scenario_id=" + current_scen_id).then(resp => resp.json()).then(data => {
        let ts_values = data["values"];
        // constant / scalar timeseries: already expanded to full length by the backend
        if(data["ts_type"] == "scalar"){
            // update scalar field value for scalar data
            let scalar_id = "id_" + param_name + "_2";
            let scalar_input = document.getElementById(scalar_id);
            if (scalar_input)
                scalar_input.value = ts_values[0];
        }
        // only attempt to plot timeseries if not scalar
        else {
            plotTimeseriesInputTrace(ts_values, param_name=param_name);
        }
        showGenerationParameters(data["generation_parameters"], data["units"], data["labels"], param_name);
    });
}

function showGenerationParameters(generationParameters, units, labels, param_name=""){
    const el = document.getElementById(param_name + "_generation_parameters");
    if (!el) return;
    const list = el.querySelector(".ts-generation-params__list");
    list.innerHTML = "";
    if (generationParameters && Object.keys(generationParameters).length > 0){
        Object.entries(generationParameters).forEach(([key, value]) => {
            const item = document.createElement("div");
            const dt = document.createElement("dt");
            const label = labels ? labels[key] : null;
            dt.textContent = label + ":";
            const dd = document.createElement("dd");
            const unit = units ? units[key] : null;
            dd.textContent = unit ? `${value} ${unit}` : value;
            dd.title = String(value);
            item.appendChild(dt);
            item.appendChild(dd);
            list.appendChild(item);
        });
        el.style.display = "block";
    } else {
        el.style.display = "none";
    }
}


function getConstantTimeseriesId(value){
    //findtsGetUrl is defined in scenario_step2.html
    $.ajax({
        type: "GET",
        url: findtsGetUrl + "/" + value,
        success: function (resp) {
            // url return {"id": None} or {"id": <id of the timeseries>}
            ts_values = resp["id"];
            console.log("retrieved values")
            //console.log(ts_values)
            //plotTimeseriesInputTrace(ts_values, param_name=param_name)
            return ts_values
        },
    });

}

function manualTabTimeseriesSelected(widgetName){
    hideTimeseriesInputTrace(widgetName);
}

function uploadTabTimeseriesSelected(widgetName){
    const uploadPane = document.getElementById(
        `upload-${widgetName}`
    );

    const fileInput = uploadPane?.querySelector(
        'input[type="file"]'
    );

    if (!fileInput) {
        return;
    }

    if (fileInput.files.length > 0) {
        //showTimeseriesInputTrace(widgetName);
        plot_file_trace(fileInput.files, plot_id=widgetName+'_trace');
    } else {
        hideTimeseriesInputTrace(widgetName);
    }

}

function selectTabTimeseriesSelected(widgetName){
    const selectPane = document.getElementById(
        `select-${widgetName}`
    );

    const selectInput = selectPane?.querySelector("select");

    if (!selectInput) {
        return;
    }

    if (selectInput.value) {
        //showTimeseriesInputTrace(widgetName);
        changeTimeseriesSelectValue(selectInput.value, widgetName)
    }
    else {
        hideTimeseriesInputTrace(widgetName);
    }

}


var PLOT_ID = "";

function changeTimeseriesSelectValue(ts_idx, param_name=""){
    console.log("widget: select");
    if(ts_idx == ""){
        console.log("No timeseries selected");
    }
    else{
        ts_idx = JSON.parse(ts_idx);
        getTimeseriesValues(ts_idx,param_name=param_name);
    }
}
function changeTimeseriesUploadValue(obj, param_name=""){
    console.log("widget: upload");
    plot_file_trace(obj, plot_id=param_name+'_trace');
    var selectID = "id_" + param_name + "_0";
    var select_input = document.getElementById(selectID);
    select_input.value = "";
    var manualID = "id_" + param_name + "_2";
    var manual_input = document.getElementById(manualID);
    manual_input.value = "";
}
function initTimeseriesManualValue(param_name="") {
    // trigger plot timeseries, as this retrieves timeseries from DB and sets TS length
    console.log("init widget:manual");
    var selectID = "id_" + param_name + "_0";
    var select_input = document.getElementById(selectID);
    // this is hacky as select does not get triggered as changed
    select_input.dispatchEvent(new Event('change'));
    hideTimeseriesInputTrace(param_name);
}
function updateTimeseriesManualValue(value, param_name="") {
    console.log("update widget:manual");
    let ts_values = (new Array(scen_ts_length)).fill(Number(value));
    hideTimeseriesInputTrace(param_name);
    // deselect uploaded timeseries field
    var selectID = "id_" + param_name + "_0";
    var select_input = document.getElementById(selectID);
    fetch(findtsGetUrl + "/" + scen_ts_length +"/value/" + value + "/").then(resp => resp.json()).then(data => {
        let ts_id = data["id"];
        if(ts_id){select_input.value = ts_id;}
        else{select_input.value = "";}
    });
}


function plotTimeseriesInputTrace(ts_values,param_name=""){
     // this refers to div id in the html template asset/dual_input.html
    PLOT_ID = param_name + "_trace";

    var graphDOM = document.getElementById(PLOT_ID);
    if(Array.isArray(ts_values)){
        myarray = []
        ts_values.forEach(el => myarray.push([el]))
        graphDOM.style.display = "block";
        processData(myarray);
        Plotly.Plots.resize(graphDOM)
    }
    else{
     graphDOM.style.display = "none";
     // reset file in memory if the user inputs a scalar after uploading a file
     var fileID = "id_" + param_name + "_1";
     var file_input = document.getElementById(fileID);
     file_input.value = "";
    };
}
function hideTimeseriesInputTrace(param_name=""){
     // this refers to div id in the html template asset/dual_input.html
    PLOT_ID = param_name + "_trace";
    var graphDOM = document.getElementById(PLOT_ID);
    graphDOM.style.display = "none";
};

function showTimeseriesInputTrace(param_name=""){
     // this refers to div id in the html template asset/dual_input.html
    PLOT_ID = param_name + "_trace";
    var graphDOM = document.getElementById(PLOT_ID);
    graphDOM.style.display = "block";
};

/* Plot update of textinput field of DualInput field */
function plotDualInputTrace(obj, param_name=""){

    // TODO get the timeseries timestamps (if exists) from a hidden safejs div with the django tag method
    jsObj = JSON.parse(obj);
    // this refers to div id in the html template asset/dual_input.html
    PLOT_ID = param_name + "_trace";

    var graphDOM = document.getElementById(PLOT_ID);
    if(Array.isArray(jsObj)){
        myarray = []
        jsObj.forEach(el => myarray.push([el]))
        processData(myarray);
        graphDOM.style.display = "block";
    }
    else{
     var fileID = "id_" + param_name + "_1";
     var file_input = document.getElementById(fileID);
     file_input.value = "";
    };

}

function updateScalarInput(array,param_name, generation_parameters=null){
    // write the array as json inside the scalar input field and trigger the change event
    var scalarID = "id_" + param_name + "_2";
    var scalar_input = document.getElementById(scalarID);
    if (scalar_input) {
        const values = array.map(el => Number(el[0]));
        const payload = generation_parameters
            ? {values: values, generation_parameters: generation_parameters}
            : values;
        scalar_input.value = JSON.stringify(payload);
        scalar_input.dispatchEvent(new Event("change"));
    }
}

function uploadDualInputTrace(obj, param_name="") {

    // Check for the various File API support.
    if (window.FileReader) {
        var array = [];
        var flist = obj;
        var myfile = flist[0];
        if (myfile) {
            if(myfile.name.includes(".csv") || myfile.name.includes(".txt")){
                Promise.resolve(getAsText(myfile, plot=false)).then(async (array) => {updateScalarInput(array,param_name);});
            }
            else if (myfile.name.includes(".xls")){
                Promise.resolve(getAsExcel(myfile, plot=false)).then(async (array) => {updateScalarInput(array,param_name);});
            }
        }

    } else {
      alert('FileReader are not supported in this browser.');
    }


}

function plot_file_trace(obj, plot_id="") {
    // Check for the various File API support.
    if (window.FileReader) {
        PLOT_ID = plot_id;

        var trace_plots = document.getElementById(plot_id);

        var flist = obj;

        var myfile = flist[0];
        if (myfile) {
        if(myfile.name.includes(".csv")){getAsText(myfile);}
        else if (myfile.name.includes(".txt")){getAsText(myfile);}
        else if (myfile.name.includes(".xls")){getAsExcel(myfile);}
        }
        trace_plots.style.display = "";

    } else {
      alert('FileReader are not supported in this browser.');
    }
}
function stripHeaderRow(rows) {
    // drop a header row (e.g. "Temperature"): its first cell won't parse as a number
    if (rows.length > 0 && !Number.isFinite(Number(rows[0][0]))) {
        return rows.slice(1);
    }
    return rows;
}

function getAsExcel(fileToRead, plot=true){
    var reader = new FileReader();

    if(plot == false){
        // return a Promise of the file parsed as a d3 csv array
        return new Promise((resolve, reject) => {
            reader.onloadend = () => {
              resolve(stripHeaderRow(parseExcelData(reader.result)));
            };
            // Read file into memory as UTF-8
            reader.readAsBinaryString(fileToRead);
          });
      }
      else{
        reader.onload = function(e) {
            processData(stripHeaderRow(parseExcelData(e.target.result)));
        };
        reader.readAsBinaryString(fileToRead);
      }

    reader.onerror = function(ex) {
      console.log(ex);
    };



  };

/* given the output of FileReader.result parse the data */
function parseExcelData(data){
    var wb = XLSX.read(data, {
    type: 'binary'
  });
   var ws = wb.Sheets[wb.SheetNames[0]];
   const nsheets = wb.SheetNames.length;
   if (nsheets > 1){
     alert("Your file has more than one sheet, only the sheet " + wb.SheetNames[0] + " will be parsed." );
   }
   var XL_row_object = XLSX.utils.sheet_to_row_object_array(ws);
   // TODO support column names (now it is ignored, info is in Object.keys)

   return XL_row_object.map(row => Object.values(row))
}



// taken from https://github.com/MounirMesselmeni/html-fileapi
 function getAsText(fileToRead, plot=true) {
      var reader = new FileReader();

      // Handle errors load
      reader.onerror = errorHandler;

      if(plot == false){
        // return a Promise of the file parsed as a d3 csv array
        return new Promise((resolve, reject) => {
            reader.onloadend = () => {
              resolve(stripHeaderRow(d3.csvParseRows(reader.result)));
            };
            // Read file into memory as UTF-8
            reader.readAsText(fileToRead);
          });
      }
      else{
        reader.onload = loadHandler;
        // Read file into memory as UTF-8
        reader.readAsText(fileToRead);
      }


    function loadHandler(event) {
        var csv = event.target.result;
        const lines = csv.split('\n');
        const comma_per_line = lines.map(line => (line.match(/,/g) || []).length);
        if (comma_per_line.length > 0 && comma_per_line.every(c => c <= 1) && !csv.includes(".") || csv.includes(";")) {
            // Safe to assume decimal comma in single-column case or semicolon as delimiter in csv
            d3array = d3.dsvFormat(";").parseRows(csv);
        } else {
            d3array = d3.csvParseRows(csv);
        }
        processData(stripHeaderRow(d3array));
    }


    function errorHandler(evt) {
      if(evt.target.error.name == "NotReadableError") {
          alert("Cannot read file !");
      }
    }
}


function processData(array_2D) {
    const ncols = array_2D[0].length;
    var dateFormat = d3.timeParse("%Y-%m-%d %H:%M:%S")
    var x = [], y = [];
    // there are only the timeseries values
    if (ncols == 1){
        for (var i=0; i<array_2D.length; i++) {
            var line = array_2D[i];
                x.push(String(i));
                y.push(line[0]);
                }
    }
    // it is assumed here that first column is timestamp and second column is timeseries values
    else if (ncols == 2){
        for (var i=0; i<array_2D.length; i++) {
            var line = array_2D[i];
                x.push(line[0]);
                y.push(line[1]);
                }
    }
    else{
        alert("File has more than 2 columns.\nIt is expected one column: the timeseries values\nOr two columns: the first one with timestamps and the second one with the timeseries values");
    }
    // provide x and y to plotly maker
    makePlotly(x,y);
}
